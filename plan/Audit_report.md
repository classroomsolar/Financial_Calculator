# MarketMind - Audit report (every unresolved audit issue, with its proposed fix)

**Workflow step 5 (Sir, 12 Dec 2026).** Read `plan/Decision_Register.md` first. This file lists every audit issue that is
still OPEN on `main` (`4058743`, 12 Dec 2026), one row per issue, with a short proposed fix. Deep research on each fix
is step 7; the gaps list (step 6) builds on this file. All times IST.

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
* **D78:** items CUT with Sir's own yes are left out (REQ-1: O002, O005, O037, O039, O040, V060, V061, V026; Dec12;
  D38-4; D38-5; D9; R16). Every item cut WITHOUT Sir's own yes is included (splitter, theme expansion, per-strategy
  evidence and sub-ledgers, variants 3-5, PC backfill, batch 7, axe, MQVL, V022/V028/V029, V019/V071, R9 ...).
* One issue = one row. Where several sources found the same problem, they share one row and all source IDs are named.
* **Kind:** BUG (code does the wrong thing), WRONG_BUILD (built against a decision), GAP (decided but not built),
  OPS (an operation or Sir's manual task not done or not proven), DOC (documents or wording).
* **Severity:** critical = can give a wrong BUY / SELL / EXIT or a wrong published number today, or leak private data;
  high = breaks or silently weakens the daily chain, or live output goes against a decision Sir made; medium = wrong or
  missing behaviour with limited effect, or a decided feature only partly built; low = docs, wording, hygiene, a missing
  test for code that works.
* Evidence = `file:line` on `main` 4058743, a commit, a run id or a data-branch file. "DevRep obs N" = `plan/Development_Report.md` section 5.
* "Sir's task" = only Sir can do it (his Google, Vercel or GitHub billing login). Choices only Sir can make are marked
  "Sir decides" and go to him as options in steps 7-8 (D78 notes).

## 1. Summary

| Severity | Open rows |
|---|---|
| critical | 2 |
| high | 17 |
| medium | 55 |
| low | 46 |
| **Total open** | **120** |

Closed since the audits (fixed, with evidence): section 9 (115 rows; AR-N30, AR-A01, AR-A05 closed 13 Dec 2026; AR-W12 and AR-W13 closed in step 7 PART A, 12 Dec 2026). Out of scope by D78: section 10.

**The two critical issues** - Sir, 12 Dec 2026 (register D79): named in the step 6 gaps list, researched in step 7,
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
| AR-N01 | Scanned pages skip the grounding and copy checks (only the keyword test on the reader's own summary runs), and nothing downgrades a red flag whose only evidence is a scanned-page item, so one paper's "hard event" read from a page image can become CONFIRMED and give SELL / EXIT. 12 Dec: 81 of 82 FE items UNVERIFIABLE_SCANNED (the 82nd had no summary); FE gave 11 of 20 red flags. | BUG | critical | `engine/news/copycheck.py:87`; `engine/news/session_mode.py:730-736` (scanned page not checkable); no reader of UNVERIFIABLE_SCANNED in `engine/redflags/` (grep); `origin/news-facts:2026-12-12/run_report_2026-12-12.json` (copy_check UNVERIFIABLE_SCANNED 81) | Now: a flag whose only evidence is a scanned-page item stays SUSPECTED and never counts toward "two papers". Then: free OCR of scanned pages before grounding, inside the reader session (PDFs never on the runner) | D64, D31, AB4-2, D20 | OBS-16, 9D OPS-08b, HO-D4 |
| AR-N02 | Pages go missing with no alarm: 12 Dec BS text ends at printed page 14 (the run report still counts 31 of 31 text sections read and records no PDF page count for a text-route file; the 20-page total is in the handover only) and the paper was only PARTIAL; ET shows 14 page markers for a paper of about 26 pages (possible same cut, not proven). No check compares the last page read with the paper's page count. | BUG | high | `origin/news-facts:2026-12-12/run_report_2026-12-12.json` (BS `printed_page_headers` 14); `engine/news/session_mode.py:293-316` (no last-page check); DevRep obs 18 | Completeness check: pages read vs PDF page count -> FAILED and re-fetch when short; reported per paper | D64, D8, D33 | HO-D1, OBS-18 |
| AR-N03 | PDF splitter not built (decision 8; cut inside D43 without Sir's own yes, reversed 12 Dec). Every file over 10 MB goes by the text route and is PARTIAL at best: ET, Mint and BS were PARTIAL on 12 Dec. | GAP | high | no splitter in the repo (`git ls-files`); `engine/config/news_reader.json:16` ("PARTIAL at best"); `engine/news/session_mode.py:134` | Google Apps Script in Sir's Drive splits each paper into parts under 10 MB before 09:30; reader reads the parts as PDF; text route stays the fallback | Dec8, D8, D33 | HO-C2, HO-D3, HO-C1 (part) |
| AR-N04 | Mint completeness cannot be proven: no page markers in its text; 10 of 16 sections were Lounge. | BUG | medium | `origin/news-facts:2026-12-12/run_report_2026-12-12.json` (Mint `printed_page_headers` 0); `engine/config/news_reader.json:25-26` | PDF route via the splitter (AR-N03); a section-count sanity check per paper until then | D64, D33 | HO-D2, OBS-18 |
| AR-N05 | The reader does not deliver facts every weekday: facts on 1 of 3 weekdays 9-11 Dec (10 Dec NO_PAPERS, 11 Dec no run - shared usage limit). | OPS | high | `origin/news-facts:runs.log` (no 11 Dec line; 10 Dec NO_PAPERS); register D55, AD14 (DevRep 3B.4) | Find each failure's cause and fix it for the next run (WR3); keep heavy work out of the quiet window (AR-G02); alert (AR-N06) | D55, AD14, D17, D72 | 9D OPS-07b, HO-C1 |
| AR-N06 | No alert by 10:30 when a weekday has no news-facts: the health check's due time is 10:45 and its runs are 11:41 / 11:45, after the list. | GAP | medium | `engine/ops/health_report.py:46` (`READER_DUE` 10:45); `.github/workflows/health_check.yml:20` (11:41 cron; ~11:45 timer; neither slot has run yet - first Mon 14 Dec) | A 10:30 check (outside timer) that alerts when `news-facts/runs.log` has no line for today | D64, PLAN-MON | HO-D7 |
| AR-N07 | Reader run record and the work disagree: the task (Mon-Fri) fired on Saturday 12 Dec 09:49, its record says FAILED at 09:50, yet filings (09:52), facts (10:03) and the morning dispatch (10:04) followed; which session did the work is unknown. | OPS | medium | DevRep obs 15; `origin/news-facts:runs.log` (12 Dec PARTIAL 10:03:53) | Find the session; correct the task's weekday schedule; record it | D17 | OBS-15 |
| AR-N08 | A reader run stopped mid-way once (restart was clean); the cause is not recorded and no stage is tested as restart-safe. | BUG | medium | handover D8 only (no trace in any log; may be the same event as AR-N07); `engine/news/session_mode.py` (no resume / checkpoint code; grep "resume" empty) | Record the cause; make each stage restart-safe with a test | D64, D17 | HO-D8 |
| AR-N09 | Full read of 95 pages / sections with four verifiers finished in about 14 minutes - to be checked against "full read, no time box". | OPS | medium | DevRep obs 17 | Spot-check facts against the PDFs in the Z.1 rehearsal (AR-O01) | D31, PLAN-Z1 | OBS-17 |
| AR-N10 | NSE filings: 3 of 6 feeds counted FAILED on 12 Dec (2 of 6 on 11 Dec); a feed is counted failed both when quiet (newest item older than the window) and when its pubDate cannot be read, and the reason per feed is never published; the runner fetched all 3 "failed" feeds with HTTP 200 at 11:17 the same day; 0 red-flag filings published so far, so pledge and results flags are missed. | BUG | high | `origin/filings-facts:runs.log` (12 Dec "failed=Corporate Actions\|Financial Results\|Reason For Encumbrance"); `engine/news/filings_fetch.py:86-91`; `engine/redflags/filings.py:147`; run 48938092591 | Tell "no new items" from a real failure (lastBuildDate, non-session day); per-feed retry; FAILED only for errors | D64, D30 | HO-D5, OBS-21 |
| AR-N11 | `FILINGS_ROUTE_LIVE = False`: a missing or failed NSE-filings day is only a DEV_GAP note, never red. | GAP | medium | `engine/ops/health_report.py:50, 291-294` | Turn it on when the filings route is live (AR-N12); until then show PARTIAL / FAILED days on the health page | B3-9, R.1b | OBS-20, AA AUD-A-07 remainder |
| AR-N12 | Free NSE-filings route after 6 Jan not built: a GitHub runner got HTTP 200 on all 6 feeds (11 Dec, and 12 Dec 11:17 IST, run 48938092591), `filings_fetch.py` exists, but the daily job reads only branch `filings-facts`; after 6 Jan only SEBI / RBI / IBBI can CONFIRM a flag (emergency SELL weak). Sir decides R.1b (new daily source). | GAP | medium | `.github/workflows/daily_run.yml:238-245`; `RESEARCH_UPGRADE_SPEC.md:688-701` (14.1); `engine/news/filings_fetch.py` | Sir decides R.1b; then a GitHub fetch step + deterministic input builder + publish to `filings-facts` | R.1b, D30, D37, D20 | HO-C8, HO-C7, SPEC-14.1-a |
| AR-N13 | Newspaper layer after 6 Jan at Rs 0 (R.4) not chosen: without a choice news is MISSING after 6 Jan. Sir decides. | GAP | medium | register R.4 INVESTIGATE; `RESEARCH_UPGRADE_SPEC.md:719-723` | Options to Sir in the step 7/8 plans (GitHub Models dropped, D54) | R.4, D37 | HO-C10, SPEC-14.1-c |
| AR-N14 | Website full articles not built (D51): headline feeds give titles and links only. | GAP | medium | `engine/news/feeds.py:12-15`; `engine/config/news_feeds.json` | Daily runner job reading every line of every free article (paywalled = headline, PAYWALLED), facts only; allowed-source list updated in the same PR | D51 | HO-C9 |
| AR-N15 | Not every expert-called stock is analysed: calls are shown only beside rank rows, list rows come from the rank band only; 12 Dec only 3 calls (all Blue Star), 0 from ET / FE / Mint; no recall check against the PDFs. | GAP | medium | `engine/decision/todays_list.py:363-372`, `:1030` (`_in_band`); `origin/news-facts:2026-12-12/run_report_2026-12-12.json` (`items_kept.stock_calls` 3) | Analyse every called stock (rank, gates, news) even outside the band; recall check of calls vs the PDFs | D65 | HO-C4 |
| AR-N16 | Theme expansion not built (decision 23; cut by D43 without Sir's own yes), and 357 of 500 universe rows have no industry, so theme and sector routing miss companies. | GAP | medium | `engine/config/theme_map.json` (33 themes); `engine/config/universe/nifty500.csv` (`industry` on 143 of 500 rows) | Fill industry / basic industry from NSE's classification; add companies to themes; measure | Dec23, D65 | HO-C5, 9D OPS-14b |
| AR-N17 | SpiceJet (9 flags on 12 Dec) was not matched to a symbol: the resolver knows only the Nifty 500 names and aliases (34 items, 24 distinct names unresolved on 12 Dec; SpiceJet 11 items). | BUG | medium | `engine/config/news_reader.json:116` (resolver `symbol_master` = `nifty500.csv`), used at `engine/news/session_mode.py:1197`; `engine/news/resolver.py:9`; no SpiceJet in `engine/news/aliases.csv` | Resolve red-flag names against the full NSE equity list (symbol only, outside the universe) | D64, AB4-4 | HO-D6, OBS-24 |
| AR-N18 | No cross-check of news against NSE filings by symbol and date (O014): the two are only pooled per symbol for red-flag levels and listed together per stock; nothing checks agreement or conflict. | GAP | medium | `engine/redflags/rules.py:594-689`; `engine/news/stock_layer.py` | Match news facts to filings by symbol and date; show agreement / conflict | PLAN-O014 | HO-C43 |
| AR-N19 | ASM / GSM / ESM surveillance lists never probed (no URL configured). | GAP | low | no ASM/GSM URL in `engine/config/redflag_sources.json` or any workflow (grep); `RESEARCH_UPGRADE_SPEC.md:682` | Find the URL on NSE's page; probe from GitHub and Apps Script; drop only if reachable from neither | PLAN-C2-2 | HO-C45, SPEC-14.1-f |
| AR-N20 | R.3 filings-headline probe has 2 runs of the 5 weekday runs it needs before it stops on 24 Dec (one hand dispatch; one Friday cron delivered on Saturday, so only one on a weekday). | OPS | medium | `gh api .../workflows/filings_headline_probe.yml/runs` total_count 2 (12 Dec) | Hand-dispatch on missed weekdays; record the comparison | R.3 | SPEC-14.1-b |
| AR-N21 | Both Moneycontrol headline feeds empty on all four days 9-12 Dec. | OPS | low | `engine/config/news_feeds.json:29-30`; DevRep obs 25 | Re-probe; fix the URLs or drop them on record | D32 | OBS-25 |
| AR-N22 | Branch `news-facts` still holds the retired 7 Dec SECRETS_MISSING files, and the news layer counts 2026-12-07 as an edition. | BUG | low | `origin/news-facts:2026-12-07/run_report_2026-12-07.json`; `engine/decision/newsfeed.py:183-190` | Skip SECRETS_MISSING days in code; delete the folder from the data branch | D57 | OBS-26 |
| AR-N23 | Morning runs started by the reader are logged as "trigger manual" (the dispatch sends only `mode`), so reader starts cannot be told from hand starts. | BUG | low | `.github/workflows/daily_run.yml:10-12, 75`; run of 12 Dec 04:34Z "trigger manual" | Reader prompt sends `trigger=reader` (in the one-time prompt change, D52) | O-4, D52 | OBS-19 |
| AR-N24 | Reader task vs docs: the task has 4 connectors (GitHub, Drive, NSE cm-market, nse-bhavcopy), its prompt allows 3, PM 6 lists 2, the register (Dec6) names 5 incl. Claude Code Remote; the prompt installs `pypdf` unpinned (CI pins 7.3.0); the handover said the task is not agent-editable, the live record shows Sir's account owns it with an updatable prompt; on 12 Dec the reader wrongly said no website check exists. | DOC | low | DevRep obs 23, 28; `PROJECT_MASTER.md:42` vs `:813` (2 connectors) and `:1032` (3); `.github/workflows/ci.yml:39` (pin); `.github/workflows/ci.yml:134` (`playwright_check.py`) | Align task, prompt v2 and docs to Dec6 in the ONE final prompt change (D52, D53); pin pypdf; name the website checks in the prompt | Dec6, D52, D53 | 9D OPS-06b, OBS-23, OBS-28, HO-D9, REG-Dec6 |
| AR-N25 | Reader prompt v2 ("read every line, not headings"; splitter parts; web facts) not yet pasted into the 09:30 task. | GAP | medium | register D52 NOT DONE; Project doc `claude/READER_TASK_PROMPT_v2_2026-12-12.txt` | Extend the draft, paste once at the end of the build (D53) | D52, D53 | REG-D52 |
| AR-N26 | Code and config still say NSE blocks GitHub (filings modules, feeds config), though a runner got HTTP 200 on all six feeds on 11 Dec. | DOC | low | `engine/redflags/filings.py:3, 55`; `engine/news/filings_mode.py:4`; `engine/news/filings_fetch.py:16`; `engine/config/nse_filings_feeds.json:2`; `RESEARCH_UPGRADE_SPEC.md:676, 712` | Correct the code and config texts with the R.1b decision (requirement rows: AR-G06) | AD13, R.1b | OBS-22, HO-C44b |
| AR-N27 | NSE Announcements feed holds only the current day (179 items at 11:17 on 12 Dec, all from 00:03 that day); the 09:30 fetch misses filings made after the close. | BUG | high | `origin/probe-results:filings_headline_probe/2026-12-12_48938092591.json` | Fetch also in the evening and ~23:40; merge by seen-set (with R.1b) | D30, R.1b | step 7 research |
| AR-N28 | Filings items without a link (Encumbrance 20 of 20, Announcements 166 of 179 on 12 Dec) can never pass `check_item`, which needs an https NSE link: pledge flags are impossible. | BUG | high | `engine/redflags/filings.py:79-81`; probe run 48938092591 | Allow `link_kind: feed` with the filing's identifiers, SUSPECTED unless a filing link exists | D30, D20 | step 7 research |
| AR-N29 | Financial Results feed frozen (same 3 items of 3 Nov 2026 on 11 and 12 Dec); counted failed, not stale. | BUG | medium | probe runs 48830738108, 48938092591 | State `stale_source`; results flags from Announcements | D30 | step 7 research |
| AR-N31 | D51's full-article web reading conflicts with the sites' own terms: Business Standard forbids robots / scripts that scrape content and requires obeying robots.txt; HT Digital (Mint) bans robots and scrapers except search engines. The planned design checked robots.txt only; other sites' terms and all robots.txt not verified. | GAP | medium | business-standard.com/terms-conditions 1.1(2), 1.1(4); HT terms 7A / 7B (version 20260811_rev01); `plan/Gaps_list.md` 18.1 G015 | Terms gate (ST9-1): body only where robots.txt and terms allow, else title + link TERMS_BLOCKED; Sir's choice #18 | D51, AD10 | steps 9-10 research (G130) |
| AR-N32 | The D32 headline feeds carry no terms record (`news_feeds.json` proves HTTP 200 only); HT's terms put its RSS feeds in scope and say separate feed terms may apply. | GAP | low | `engine/config/news_feeds.json`; HT terms 7B | Record each publisher's feed terms with the date read; drop a forbidden feed with the reason | D32 | steps 9-10 research (G131) |
| AR-N33 | R.1b's runner fetch of NSE's RSS feeds was planned without reading the feeds' terms; NSE's website terms forbid systematic automated collection on or in relation to the website. | GAP | low | nseindia.com/nse-terms-of-use (13 Dec 2026); `plan/Development_SoFar.md` B7-2 | Read the feed terms before step 12 (they bear on the reader's D30 fetch too) and record them in B7-2; if they forbid it, #1 option (a) is withdrawn | R.1b, AD13, D30 | steps 9-10 research (G133) |

## 3. Decision engine, sell rules, Today's list, expert scorecard (AR-E)

| ID | Issue (plain words) | Kind | Severity | Evidence | Proposed fix | Register row | Source |
|---|---|---|---|---|---|---|---|
| AR-E01 | A stock with an unadjusted demerger is still RANKED on the series with the false drop; only its BUY is blocked and the stop-loss / trim are switched off across the ex-date. The weekly rank exit (D22a) still applies, so a held stock can get a false SELL - in the paper ledger and in Sir's holdings verdict (the browser suppresses only STOP_LOSS / TRIM). Live file: HINDUNILVR rank 116, HEGAM 342, VEDL 399, each with `DEMERGER_UNADJUSTED_REVIEW`. | WRONG_BUILD | critical | `engine/decision/prices.py:292-295`; `engine/decision/rules.py:274-279` (rank exit), `:296-307` (text: D22a still applies); `website/assets/wealth_core.js:1043, 1113-1114`; live `website/data/latest.json` watchlist | While a demerger is unadjusted: no rank exit (WATCH DATA) in `rules.py` and `holdingVerdict`, or keep the stock out of ranking for the +/-20-session window as the backtest does (W3a-2); real cure = reviewed ratio rows (AR-D04) | AB1-5, W3a-2, Dec16, D22a | 9D CODE-03b, OBS-9b, 3A15-10, REG-AB1-5 |
| AR-E02 | Weekend edition rule: `edition_date` maps Saturday / Sunday to Friday, so the Saturday 12 Dec runs ignored that day's facts (published 10:03) and so all 20 of its newspaper red flags (2 resolved: YESBANK, VEDL; 18 unresolved); the weekend list went out with news MISSING and only the 2 FORTIS flags of the 9 Dec window. | BUG | high | `engine/decision/calendar.py:80-86`; used at `engine/decision/pipeline.py:332`; `origin/daily-log:daily_log.txt` (12 Dec 12:23: news MISSING, red flags 2); run 48931440147 | Edition = the newest published news-facts edition on or before today (Saturday's own when present); test with a Saturday facts file | AB5-1 | HO-C3, OBS-1, 3A15-1 |
| AR-E03 | Weekend runs replace Friday's list (D62): on Sat 12 Dec the weekly (09:13), manual morning (10:05, FINAL) and catch-up evening (12:23, PROVISIONAL) runs each committed `latest.json`; the last put a PROVISIONAL list over the FINAL one for the same close. The evening run came from Friday's 19:27 market-data cron delivered at 12:22 Saturday. `publish_check` blocks only market hours, and a test asserts that a Saturday evening list publishes. Live list now: close 2026-12-11, evening, PROVISIONAL, news MISSING. | WRONG_BUILD | high | commits `5994a01`, `bba13a7`, `e612b62`; `engine/ops/schedule_guard.py:332-347`; `engine/tests/test_audit_b_f2_ops.py:95` (Saturday case); runs 48943851508 -> 48943877126 | `publish_check`: no evening / weekly commit from Friday after the close to Monday 09:00; an evening list never replaces a FINAL list of the same close; weekly ledger work still runs; change the Saturday test case | D62, S10, AB5-1, AUD-B-04 | NEW-01, OBS-2, REG-D62 |
| AR-E04 | Expert scorecard prices each call at the OPEN of the edition date, an open that passed before the 09:30 reader published it; Sir decided the day's average traded price after publication. Docstring and glossary still say "read before 09:15" / "Monday's 9:15 open". | WRONG_BUILD | high | `engine/decision/scorecard.py:3-4, 35-38, 124`; `website/data/glossary.json:2089` | Price at the VWAP of the first session after publication (store traded value / volume); update glossary and docstring | Dec10, D24, PLAN-4 | 9D OPS-18, OBS-4a, 3A15-3, HO-C20, HO-C30 (OPS-18) |
| AR-E05 | Expert hit rates are shown with no 20-call gate (R9). | WRONG_BUILD | high | `website/assets/app.js:1216-1217` (hit rate raw / shrunk always rendered) | Hide hit rates below 20 resolved calls ("too few calls"); node test | R9 | HO-C21 |
| AR-E06 | When one held position cannot be valued, TRIM and all weekly BUYs are skipped with no row or note saying why. | BUG | high | `engine/decision/rules.py:74` (total None), `:310` (TRIM needs total), `:343` (BUYs need total) | Emit a WATCH DATA row and a list note naming the unvalued holding and the skipped rules; value at last close where the rules allow | D22d, S5, D21 | OBS-6b, 3A15-6, REG-D22d, REG-S5 |
| AR-E07 | A held stock that is INSUFFICIENT_DATA is never rank-exited at the weekly check and gets no WATCH row. | BUG | medium | `engine/decision/rules.py:277` | WATCH DATA row "data gap - rank exit not checked"; Sir decides after how many weekly checks it exits | D22a, S5 | OBS-6a, 3A15-5, REG-D22a |
| AR-E08 | The store writes `CA_RESIDUAL_ABOVE_12PCT` (15 symbols) but nothing reads it, so a possibly mis-adjusted series feeds ranks and stops unchecked. | WRONG_BUILD | medium | `engine/universe/backfill.py:406` (only writer; no reader in `engine/`) | Read it in `prices.py` as a data gate (no BUY, WATCH DATA on a held stock) until a reviewed override row clears it | 6C-S6 | 9D DATA-08b, OBS-9a, 3A15-9, REG-6C-S6 |
| AR-E09 | Profit-taking (D22e): the engine emits nothing; the browser has only an INFO "ahead of goal" chip; no sell-review prompt (V050). | WRONG_BUILD | medium | `engine/decision/rules.py:21`; `website/assets/app.js:808` | Goal-met / profit sell-review prompt on the page and a model-ledger note; never a forced sale | D22e | HO-C6, OBS-3, 3A15-2 |
| AR-E10 | Quality score for overlapping index lists: a stock in both Nifty 200 and Midcap 150 lists scores 0.333 vs 0.5 (about 35 momentum places); the comparison Sir asked for before deciding was never run. Sir decides after it. | GAP | medium | `engine/quality_lists.py:7-11, 482-501`; `engine/scoring.py:12` | Run the "member of any list" variant in the backtest; put the choice to Sir | Dec11, PLAN-4 | 9D CODE-12, HO-C22, HO-C30c |
| AR-E11 | Every qualifying expert source moves a rank by the full +/-5 places; D18 says "at most". | WRONG_BUILD | low | `engine/decision/scorecard.py:135-142` | Confirm with D18 wording; scale the move by the evidence or record full +/-5 as the rule | D18 | OBS-4b |
| AR-E12 | The evening note says "no rule fired" when the orders were already recorded by an earlier run on the same close. | BUG | low | `engine/decision/pipeline.py:576-582` | Separate "already recorded on this close" from "no rule fired" | S9 | OBS-5, 3A15-4 |
| AR-E13 | Momentum divides each window's return by that window's own volatility while the code calls it "NSE-index style" (NSE uses one 1-year volatility). | DOC | low | `engine/scoring.py:1, 8-10, 111-118, 132-135` | Check NSE's method; align code or wording (R3 variant decides the live formula) | PLAN-4, R3 | 9D CODE-16, HO-C30d |
| AR-E14 | A newer quality-list snapshot in the store is adopted automatically (integrity checks, no human review). | WRONG_BUILD | low | `engine/quality_lists.py:327-341` | A review gate or a WATCH note before a new store snapshot is used | S3 | 9D CODE-17b |

## 4. Data store, backtest, paper ledger, costs and tax (AR-D)

| ID | Issue (plain words) | Kind | Severity | Evidence | Proposed fix | Register row | Source |
|---|---|---|---|---|---|---|---|
| AR-D01 | Paper ledger and paper clock credit no dividends and no T-bill interest on idle cash, while the TRIs they are compared with include dividends: the D39 switch-on marks (12 / 24 months, from 14 Dec) will understate the model. | WRONG_BUILD | high | `engine/decision/rules.py:68-77` (nav = cash + marks); `engine/decision/paper_clock.py:99-112`; no dividend / cash yield in either file | Credit NSE DIVIDEND rows on the ex-date and the in-force T-bill yield on cash in the ledger replay (same rules as the backtest, 6C-M1, 6C-M5) before the clock's first mark | S9, B4-4, D39 | 9D BT-01b, OBS-7, 3A15-7 |
| AR-D02 | 106 symbols still miss 7,913 sessions (mostly 2022-24 PSU winners), recorded as gated, not repaired; 102 of 500 live rows carry `SOURCE_SERIES_COLLISION` (gaps within the S4 limit), incl. NTPC, PFC, IRFC and 4 of the 20 BUY rows (PETRONET, MAHABANK, COFORGE, PERSISTENT). | GAP | medium | register AB6-2, 6C-S3 (gated list); live `website/data/latest.json` | One-time backfill from NSE archive bhavcopies on Sir's PC (D69), reviewed, then the same backtest re-run | PLAN-PC, AB6-2 | 9D DATA-03, HO-C32 |
| AR-D03 | The fixed past-member walker was never run: 15 past members (incl. HDFC, PEL) still PARTIAL; the audited report flags SURVIVORSHIP_PARTIAL. | OPS | medium | `engine/universe/past_members.py:191, 255-260`; no manifest entry with `walk_rev`; `PROJECT_MASTER.md:2091` (M3) | Dispatch `past_members.yml` on a weekend; check the 15; PC backfill for what the MCP cannot give | 6C-S4, PLAN-PC | 9D DATA-05b, OBS-11, 3A15-13c, SPEC-16.3 |
| AR-D04 | Demerger ratio row type missing (TATAMOTORS -> TMPV unresolved, the letter not found in a primary copy) and two renames not joined (SAMMAANCAP; TMPV). | GAP | medium | `engine/universe/ca_overrides.py:22, 35` (no ratio type); `engine/config/corporate_action_overrides.json` (1 row); register AB6-1 note | Find the company / NSE letter; add the reviewed ratio row type with its first row; join the renames once read in a primary source | Dec16, AB6-1 | HO-C23, 9D DATA-02b, SPEC-16-c |
| AR-D05 | The backtest keeps its own copy of the ranking maths and its news variant uses a constant news score, so criterion C5 compares only two weightings. | WRONG_BUILD | medium | `engine/backtest.py:456-482` (news = 1.0 at :474) | Call the live scoring code; drop or redefine C5 until historical news exists | B8 | OBS-10, 3A15-11 |
| AR-D06 | The store labels its series "daily-use adjusted, not backtest-approved", yet the backtest reads it (D15: backtest history is human-reviewed). | WRONG_BUILD | medium | `engine/universe/store.py:33`; `engine/backtest.py:1991` | A review step that marks series backtest-approved, or change D15's wording with Sir | D15 | OBS-13b |
| AR-D07 | Switch-on tests 2 and 3, the sunset rule and the 12-month warning not built; the model's after-tax value (realised lots by FY, tax on redeeming open positions, investor dividend slab tax - BA-1) is missing, so test 2 is NOT_COMPUTED. At the 30% slab the backtest lead over NIFTY 50 TRI falls from 0.52 to about 0.1 point. | GAP | medium | `engine/decision/paper_clock.py:235-238` (test2 NOT_COMPUTED); `engine/backtest.py:1759` (flag only); `website/data/performance_evidence.json:90` | Build the model after-tax value (slab as a dated assumption), tests 2-3, sunset and the 12-month warning before the 12-month mark | D39, B4-6, BA-1 | HO-C25, BA-1 |
| AR-D08 | Backtest pays FY tax from cash even when cash goes negative (interest-free overdraft, FY2023-24: Rs 20,390.90 paid from Rs 293.04); flag only, untested. | WRONG_BUILD | low | `engine/backtest.py:2062, 2087` (`TAX_EXCEEDED_CASH`) | Sell the needed amount (or charge the T-bill rate on negative cash); its test is in AR-D25 | BA-2 | BA-2, 9D BT-09b, REG-BA-2 |
| AR-D09 | The backtest report still names its last year "out_of_sample", although the audit found it is not unseen (BA-3). | DOC | low | `engine/backtest.py:1278, 1396-1397, 1700` | Rename the field (in-sample last 12 months) or add a caveat field | BA-3 | BA-3 remainder |
| AR-D10 | The published verdict fills at the next open, which Sir cannot get from a ~10:40 list; the T+1 VWAP result exists but is not labelled "your execution" or shown. | GAP | medium | `engine/backtest.py:87` (`EXECUTIONS`); `engine/config/backtest.json:42`; `engine/config/backtest_verdict.json` (next-open only) | Show the T+1 VWAP result beside the verdict, labelled "your execution" (or make it the basis) | PLAN-4, D76 | 9D BT-05, HO-C30a |
| AR-D11 | Docs promise Sortino, a rolling 3-year view and an index-fund comparison that the report does not give. | DOC | low | `RESEARCH_UPGRADE_SPEC.md:305`; no `sortino` in `engine/backtest.py` (grep) | Add the metrics or remove the promise | PLAN-4 | 9D BT-10, HO-C30b |
| AR-D12 | The Performance page shows the error band but no per-year table, and nothing tests the Performance-page table. | GAP | medium | `website/data/performance_evidence.json` (no per-year rows); `website/assets/app.js:1225-1250` | Add per-year rows (partial-year marks, AUD-A-10) to the file and page; node / browser test | B2-10 | 9D BT-03b, REG-B2-10 |
| AR-D13 | Index-fund tax shadow not computed: TER and exit load null and no fund chosen yet (AMC web pages read 11 Dec; factsheet PDFs never tried), so the "Nifty 50 index fund after costs and tax" comparison is NOT_COMPUTED. | GAP | medium | `engine/config/costs_tax.json:293-313` (TO_FILL, null); `PROJECT_MASTER.md:2075` | Dated TER / exit load from AMC factsheet PDFs (primary pages) | D38-8, 6A-8, B4-10, D25 | HO-C24, SPEC-16-a |
| AR-D14 | Benchmarks not complete: no Nifty500 Multifactor MQVLv 50, no long-history Momentum 30 / Quality 30 blend, optional NIFTY Alpha Low-Vol 30 never fetched. | GAP | medium | `engine/config/benchmarks/manifest.json` (4 files) | Fetch through `benchmarks-probe` + reviewed PR; or drop the optional one on record | PLAN-2 | HO-C29, SPEC-16-b |
| AR-D15 | 2027 NSE holiday list and the Jan-Mar 2027 PPF rate not added (due 31 Dec): every 2027 weekday counts as a session (stale data after each holiday from 26 Jan); the PPF rate expires on the first run whose data date is after 2026-12-31 (2027-01-01 if that is a session) and the health check goes red (`engine/ops/expiry.py:54`; `engine/ops/health_report.py:332-334`). | OPS | medium | `engine/config/nse_holidays.json` (2026 only); `engine/decision/calendar.py:67-73`; `engine/config/costs_tax.json:316-322` (valid_until 2026-12-31); live note HOLIDAY_LIST_MISSING_2027 | Add both from official sources (NSE circular; Finance Ministry notification) as dated, sourced entries before 31 Dec | PLAN-REN, AUD-B-11 | 9D CODE-11b, 9D DATA-15, AB AUD-B-11, HO-C40a, SPEC-15 |
| AR-D16 | Statutory rates sourced to a broker or news page (STT, GST: zerodha.com; LTCG exemption: freefincal; 87A: taxguru; PPF: Business Standard, SECONDARY); stamp-duty notification S.O. number not read. | DOC | low | `engine/config/costs_tax.json:24, 35, 139, 231, 264, 322`; spec 15 stamp duty | Re-source each to the Act / CBDT / gazette / Finance Ministry notification | P5, AUD-B-11 | 9D DATA-16, HO-C40b, SPEC-15-c |
| AR-D17 | NSE exchange charge for 1 Apr - 30 Sep 2024 has no value of its own (2023 rate used, flagged APPROXIMATE); `costs_tax.trade_cost` does not read `verified_until` (only the backtest derives the flag). | GAP | low | `engine/config/costs_tax.json:56`; `engine/costs_tax.py:164-172` vs `engine/backtest.py:1345-1352` | Read circular NSE/FA/61137 from a primary copy; move the verified_until check into `rate_on` so every caller gets the flag | AUD-A-12 | AA AUD-A-12 remainders, OBS-13a |
| AR-D18 | Investor Protection Fund (IPFT) contribution not modelled: Rs 10 per crore each side from 1 Apr 2023 (NSE/FA/56129) to 28 Feb 2026 (NSE/FA/73061), missing from the 2023-24 and the 1 Oct 2024 - 28 Feb 2026 entries (step 7: the earlier "from 1 Jan 2021" was wrong). | GAP | low | `RESEARCH_UPGRADE_SPEC.md:850-852` ("not modelled"); NSE circulars FA56129, FA73061 | Separate dated `ipft_contribution_rate` key added in `trade_cost` | P5 | SPEC-16.1-a |
| AR-D19 | Two weekly T-bill results (21 Oct, 11 Nov 2026) not entered. | GAP | low | `engine/config/tbill_91d_history.json:11-14` | Fill from the December 2026 RBI Bulletin table | 6C-M6 | SPEC-15-a |
| AR-D20 | Backtest, algo backtest and index-fund shadow call `fy_tax` / `is_long_term` and drop the new out-of-date tax flags (AUD-B-09 says callers must show them). No effect until 31 Mar 2027. | WRONG_BUILD | low | `engine/backtest.py:725, 1016-1019, 1587-1592`; `engine/algo/algo_backtest.py:142-144`; `engine/costs_tax.py:233-247` | Carry EXPIRED_RATE flags into the report flags | AUD-B-09 | NEW-04 |
| AR-D21 | An exit filled at an out-of-date cost is marked `cost_status` OUT_OF_DATE in the ledger, but nothing reads it (not in latest.json, Performance or the clock). | GAP | low | `engine/decision/rules.py:141-149`; `cost_status` only in `rules.py` and `engine/decision/ledger.py:19` (grep) | Count OUT_OF_DATE fills in the paper-ledger status | AUD-B-08 | NEW-05 |
| AR-D22 | Research variants: 3-5 pre-registered variants (D67) not registered; `paper_clock.json` still says "D43 allows at most 2". | GAP | medium | `engine/config/paper_clock.json:12-13` | Pre-register 3-5 variants; fix the note | D67, B4-5 | HO-C13, REG-B4-5 |
| AR-D23 | 6E research families (D44), R3, R4, R8 and the one-time IIMA factor-data download not scheduled (IIMA window closes 6 Jan); walk-forward validation (O034) not applied to the rank model. | GAP | medium | register D44, D45, R3, R4, R8; `engine/market_engine.py:442` (walk-forward only in the legacy engine) | Schedule before 6 Jan (IIMA); plan walk-forward for the model backtest; Sir decides each rejected research item (RES-2) | D44, D45, R3, R4, R8, RES-2 | HO-C37, HO-C34 |
| AR-D24 | Dividend reconciliation built as a plausibility band, not the planned 3 stocks x 2 years equality check (changed without Sir's yes). Sir decides. | WRONG_BUILD | low | `engine/backtest.py:161-192` | Put band vs equality to Sir (step 12) | 6C-M4 | HO-C46 |
| AR-D25 | Tests missing for working backtest choices: semi-annual check days (March / September), ranks 201-500 slippage mapping, TAX_EXCEEDED_CASH. | GAP | low | `engine/backtest.py:779-784`, `:677-679`, `:2062, 2087`; no test (grep `engine/tests`) | Add three tests | B3, B5, B7 | REG-B3, REG-B5, REG-B7 |
| AR-D26 | Paper ledger / clock value a holding across an unadjusted demerger on the unadjusted series: false NAV loss. | WRONG_BUILD | medium | `engine/decision/rules.py:68-77`; `engine/decision/paper_clock.py:99-112` | Value at the last pre-ex close (ESTIMATED_DEMERGER) until a price-factor row exists | B4-4, D39, S9 | step 7 verifier |

## 5. Algo engine (AR-A)

| ID | Issue (plain words) | Kind | Severity | Evidence | Proposed fix | Register row | Source |
|---|---|---|---|---|---|---|---|
| AR-A02 | Each strategy's evidence (R1 bar: t-stat, placebo percentile, deflated Sharpe, bootstrap) is not computed or shown; decision 24 (every strategy's measured strength shown) not built (cut without Sir's own yes). | GAP | medium | `engine/config/algo_stats.json` (win rate, PF, CAGR only); `engine/research/backtest_evidence.py:214` (model-level placebo only) | Compute the R1 bar per strategy in the weekly job; show it on the Algo Lab | R1, Dec24 | 9D BT-02b, HO-C16, HO-C17 |
| AR-A03 | R2 (demote about 12 strategies, drop gap-up continuation and squeeze) waits for the per-strategy numbers. | GAP | low | register R2 NOT DONE | Decide from AR-A02's numbers; change `algo.json` | R2 | HO-C18 |
| AR-A04 | Per-strategy algo paper trading / sub-ledgers (O035, W11) not built (cut by D43 without Sir's own yes). | GAP | medium | no sub-ledger code in `engine/` (grep) | Build per-strategy sub-ledgers on `paper-ledger` | PLAN-5 | HO-C31 |
| AR-A06 | An open algo signal across an unadjusted demerger is closed STOPPED by the false fall; a holding Sir marked as an algo position then shows SELL. | BUG | high | `engine/algo/live.py:207-238` (`update_open`); `website/assets/wealth_core.js:1113-1115` | `state_reason DEMERGER_UNADJUSTED`; ALGO_* suppressed under DEMERGER_CHECK | D79, AB1-5 | step 7 verifier |
| AR-A07 | Derived post-tax excess fallback disagrees with the stats file's own post-tax comparison by about 1.2 points (ma_cross_20_50: -2.52 derived vs -3.69 file). | BUG | low | `engine/algo/live.py:88-104`; `engine/config/algo_stats.json` | Use the post-tax curve's first value, not capital, or drop the fallback (files now carry the field) | 6A-5, P5 | found 13 Dec 2026 |
| AR-A08 | `algo_backtest.py:590` writes `benchmarks.dir` as whatever path it is given; G122 was closed only by the 13 Dec data, so a hand run with an absolute path brings a sandbox path back into the committed stats file. | BUG | low | `engine/algo/algo_backtest.py:590`; `engine/config/algo_stats.json:22` | Write the path relative to the repo root; refuse a path outside the repo | PLAN-6 | found 13 Dec 2026 (step 8) |

## 6. Website (AR-W)

| ID | Issue (plain words) | Kind | Severity | Evidence | Proposed fix | Register row | Source |
|---|---|---|---|---|---|---|---|
| AR-W01 | Planner still suggests "start with 25% in the stock model", with no switch-on check; the MF list has only UTI Nifty 50. Against D39 (0% DIY until switch-on) and D66 (Momentum 30 + Quality 30 index-fund core). | WRONG_BUILD | high | `website/assets/wealth_core.js:275-276, 339, 352-355`; `website/assets/app.js:958`; `engine/config/mf_watchlist.csv` (1 row) | Satellite row = "passive factor index fund until the switch-on rule is met" (0% DIY); the factor fund NAVs come from AR-W02 | D39, D66, P1 | HO-C12, OBS-29 |
| AR-W02 | Mutual-fund coverage thin: one NAV published; MF review (O024, O025, V037) not planned. | GAP | medium | `engine/config/mf_watchlist.csv`; `origin/daily-log:daily_log.txt` ("MF NAVs 1") | MF NAV list (factor index funds first) + MF review page | PLAN-MF, G1 | HO-C15 |
| AR-W03 | Weight and the trim alert are per holdings row: two lots of one stock (two demat accounts) are not added, so a stock above 10% in total can show no TRIM. | WRONG_BUILD | medium | `website/assets/wealth_core.js:726-730`; `PROJECT_MASTER.md:1623-1625` | Sum rows by symbol for weight and trim; keep per-row P&L | Dec2, AB2-5 | 9D WEB-08b |
| AR-W04 | Trailing stop on holdings sees only about 260 sessions; an older peak is missed (amber "partly checked" chip). | GAP | medium | `engine/config/model.json:37`; `website/assets/wealth_core.js:573-583`; `website/assets/app.js:864-865` | Publish each stock's all-store highest close with its date and use it | AB2-7 | 9D WEB-09, HO-C35 |
| AR-W05 | Holdings never get a live price: the guard quotes BUY rows only, so SELL / TRIM tickets print no limit (V057). | GAP | medium | `engine/decision/todays_list.py:768` (BUY rows only); `PROJECT_MASTER.md:2040` | Quote held / SELL / TRIM symbols with the same cm-market guard (holdings stay in the browser) | PLAN-V057 | HO-C36, AA AUD-A-04 remainder |
| AR-W06 | "i" help not on every control: 7 Planner tool inputs and the 2 inputs of every XIRR row have none; 336 of 394 glossary terms have no formula (help rule narrowed to 5 pages without Sir's own yes). | GAP | medium | `website/index.html:215-220, 240`; `website/assets/tools.js:37`; `website/data/glossary.json` (58 of 394 with formula) | `data-term` on each control; complete the glossary; test that every control has an "i" with definition, formula, example | D29 | HO-C11, OBS-30 |
| AR-W07 | No axe accessibility check in CI and no A6 UX / accessibility audit; PM 8 claims an axe result. | GAP | medium | `.github/workflows/ci.yml`, `website/tests/playwright_check.py` (no axe); `PROJECT_MASTER.md:1314` | Add axe to `playwright_check.py`; run A6; fix the PM line | PLAN-3 | HO-C28 |
| AR-W08 | Batch T tax features (idle-cash vs debt vs FD post-tax, per-demat FIFO, Feb-Mar harvest preview) not built. | GAP | medium | register PLAN-T NOT DONE | Build with vectors, each rule checked in the Act text first | PLAN-T | HO-C38 |
| AR-W09 | Groww statement -> holdings.csv mapping never tested on a real export. | GAP | low | register PLAN-O001 PARTIAL | Mapping guide + test on an anonymised export | PLAN-O001, D6 | HO-C42 |
| AR-W10 | 5-minute morning guide (D-17) and dated latest.json history (D-08) not built. | GAP | low | no guide or history path (`git ls-files`) | Write the guide; keep dated latest.json copies on a data branch | DL-01..22 | HO-C48 |
| AR-W11 | latest.json is 2.1 MB and fetched with `no-store` on every visit; it also publishes the GitHub runner's absolute folder path (`watchlist[].components.quality_source`). | BUG | low | `website/data/latest.json` (2,121,104 bytes); `website/assets/app.js:1573-1574`; `website/vercel.json` (`/data/` no-store); `engine/quality_lists.py:487` | Repo-relative path; trim or split price history; revalidate (ETag) instead of no-store | PLAN-6 | 9D WEB-20 |
| AR-W14 | MF NAV step does not check the NAVAll scheme name / plan / option of a listed code: a wrong code publishes another fund's NAV silently. | BUG | medium | `engine/sources/mf_nav.py`; `engine/config/mf_watchlist.csv` | `tracks` / `expect` columns; NAME_MISMATCH -> MISSING | PLAN-MF, D66, P5 | step 7 research |
| AR-W15 | MF overlap (O024) for active funds has no allowed source (rule 3: AMFI NAVAll and MFapi give NAVs only); only index-fund overlap is possible (niftyindices lists). | GAP | low | CLAUDE.md rule 3; `engine/sources/mf_nav.py`; requirement O024 | Index-fund overlap only, active funds marked 'no allowed source'; Sir's choice #19 | PLAN-MF | steps 9-10 research (G132) |

## 7. Operations, workflows, schedules, security (AR-O)

| ID | Issue (plain words) | Kind | Severity | Evidence | Proposed fix | Register row | Source |
|---|---|---|---|---|---|---|---|
| AR-O01 | No weekday has run the full automatic chain (0 of 3: 9, 10, 11 Dec; 10 Dec news MISSING - no papers; 11 Dec no reader run and no morning list; Saturday 12 Dec also news MISSING); the Z.1 real-weekday rehearsal has never run. | OPS | high | DevRep 4.3, obs 31; `origin/daily-log:health/2026-12-11.json` ("morning list ... not published"); register PLAN-Z1 NOT DONE | Fix AR-E02, AR-N05; run Z.1 on a real weekday with no hand-started run | G1, D68, PLAN-Z1, D46 | OBS-31, HO-C19, HO-C27 |
| AR-O02 | Outside timer only half proven: the only timer run is the Saturday weekly (run 48926632365); no weekday 19:05 / 22:05 / 10:45 run shows trigger "timer"; Sir's re-paste of the script and the 5-trigger `install` (AUD-B-03) not verified; GitHub's own crons ran 10-17 hours late. | OPS | high | `gh api .../daily_run.yml/runs` (one "weekly trigger timer"); `.github/workflows/market_data.yml:82-83`; `daily_run.yml:60-61`; DevRep obs 32, 33 | Check the Apps Script triggers page (5 triggers) and the next weekday run titles; record | D41, O-1, Dec7, R12, AUD-B-03 | 9D OPS-05, OBS-32, AB AUD-B-03 |
| AR-O04 | The weekly benchmarks refresh has never run (not even 12 Dec): TRI files end 2026-12-08, so the paper clock's index lines will be MISSING; published texts still say "no refresh job yet" and the survivorship text in the live manifest is out of date. | OPS | medium | `gh api .../benchmarks_weekly.yml/runs` total_count 0; `engine/config/benchmarks/manifest.json` (last_date 2026-12-08); `engine/decision/latest21.py:36, 136, 160, 172`; `engine/universe/backfill.py:58-65` | Dispatch once; start it from the timer or the weekly run; reword the texts | B4-9, B2-10 | 9D DATA-11b, OBS-33, 3A15-13a, OBS-14, 3A15-12, REG-B4-9 |
| AR-O05 | Health check fails open: when the holiday file is not VERIFIED or cannot be read, `list_years` becomes an empty set (not None), so every missing reader or morning run becomes an UNCONFIRMED_SESSION note and never goes red (the docstring says the opposite). | BUG | medium | `engine/ops/health_report.py:391` (`... else set()`), `:400`, `:213`; docstring `:168` | Pass None when the status is not ok; test | AUD-B-05 | NEW-02 |
| AR-O06 | In a year the holiday list does not cover (all of 2027 until AR-D15), a missing reader or morning run is only a note on EVERY weekday; nothing turns it red once the store shows the day was a session. | WRONG_BUILD | medium | `engine/ops/health_report.py:213-215, 242-245, 263-265`; `engine/ops/schedule_guard.py:360-404` | Next day, when the store shows the day WAS a session, turn yesterday's UNCONFIRMED into OPERATIONAL | AUD-B-05 | NEW-03 |
| AR-O07 | A morning list publishes at any hour, so a hand-run or re-run morning job after the evening list replaces it with a list built after the close. | WRONG_BUILD | low | `engine/ops/schedule_guard.py:339-340` | Morning publishes only 09:00-15:30 IST on a session (or before the next evening commit) | AUD-B-04 | NEW-06 |
| AR-O08 | In a year without a holiday list, a slow NSE MCP at 22:05 on a real session is read as a holiday (22:27 cron skips, evening runs on the old close, health stays green). | WRONG_BUILD | low | `engine/ops/schedule_guard.py:356, 376-377, 400-402` | Also require next-day MCP history showing no bar for that date before calling it a holiday | AUD-B-05 | NEW-07 |
| AR-O09 | Daily monitoring workstream: no review record; the 11 Dec failures have no investigate / fix entry. | GAP | medium | `origin/daily-log` (only `daily_log.txt`, `health/`, `logs/`); `origin/daily-log:health/2026-12-11.json` | Review record file on `daily-log` with investigate -> fix -> verify entries (no new scheduled task, D53) | PLAN-MON, D46 | HO-C14 |
| AR-O10 | Audits A2-A5 never run end to end (Audit B checked code only); A8 (first 10 live days) and A9 (W11) of DL-01..22 not done either. | GAP | medium | register DL-01..22 (D-19), PLAN-Z1 | Run A2-A5 by an independent agent during Z.1 | DL-01..22, PLAN-Z1, D46 | HO-C49 |
| AR-O11 | The live-price guard has never run in market hours; the failed-run banner and automatic retry (O-5) have never run live (`run_status.json` NONE). | OPS | medium | DevRep 3A.15 item 13, obs 35; `website/data/run_status.json` | Prove both in Z.1 (a planted failure for the retry) | B3-3, Dec18, O-5 | 3A15-13b, OBS-35 |
| AR-O12 | GitHub Actions minutes of the private repo unknown (billing API shows 0); the $0 spending limit unconfirmed. Sir's task (Billing page). | OPS | medium | DevRep obs 36; register PLAN-C3-1 INVESTIGATE | Sir confirms the limit; a monthly minutes line in the health record | PLAN-C3-1, D37 | 9D OPS-17b, OBS-36 |
| AR-O13 | Project skills out of date: at least two descriptions describe the old timeline (india-quant-engine: 07:00 reader; india-745-morning-digest: 10:30 digest publishing filings); DevRep obs 27 names four; skill bodies are outside the repo. | DOC | medium | DevRep obs 27; skill descriptions (outside the repo) | Six skill cards after the engine fixes (D63) | D63 | OBS-27, HO-C26 |
| AR-O14 | Workflow actions pinned by tag (`actions/checkout@v7`, `setup-python@v7`, artifact `@v4`), not by commit SHA. | OPS | low | `.github/workflows/ci.yml:28-29, 91, 115`; `.github/workflows/benchmarks_weekly.yml:70, 109` (artifact `@v4`); every workflow | Pin each action to a full commit SHA, tag in a comment | PLAN-6 | 9D OPS-20 |
| AR-O15 | Live paths still import legacy modules (`build_latest.py` for holidays, NAVs, sessions; `market_engine.ema`). | WRONG_BUILD | low | `engine/run_daily.py:59-62`; `engine/scoring.py:63`; `engine/ops/health_report.py:386`; `engine/ops/schedule_guard.py:104, 392` | Move the used functions into current modules; then remove the legacy builder | D57 | OBS-12 |
| AR-O16 | Stale workflow comments after AUD-B-07 / AUD-B-04 (weekly "skips if a weekly run succeeded today"; notice always says "evening run"; commit-time check not mentioned). | DOC | low | `.github/workflows/daily_run.yml:21-23, 61, 302` | Reword the three lines | AUD-B-07 | NEW-08 |
| AR-O17 | Frozen-fixture tests: the helper claims an "entries never overlap" rule that does not exist; the "frozen copy unedited" test checks 4 fields, not a hash; live cost values have no plausibility range (0.2 typed as 2.0 passes CI). | GAP | low | `engine/tests/frozen_config.py:8`; `engine/tests/test_audit_b_f1_config_rules.py:38-72, 133-141` | Fix the docstring or add the overlap rule; pin a sha256 per frozen file; per-key sanity bounds | AUD-B-01 | NEW-09, NEW-10 |
| AR-O18 | CI says 2144 passed, 3 skipped; 2160 tests are collected locally - not reconciled. | OPS | low | DevRep obs 41 | List skipped / deselected once; record | none | OBS-41c |
| AR-O19 | Some work went straight to `main` without a PR (e.g. `9b7cdb6`); branch protection is not available on this private plan. | OPS | low | commit `9b7cdb6`; `gh api .../branches/main/protection` -> HTTP 403 | Keep the PR rule (CLAUDE.md rule 9); CI on every push | AD16 | OBS-39 |
| AR-O20 | 19 VERIFY lender rows (12 nbfc, 7 other_financial) not confirmed. Sir's task. | OPS | low | register PLAN-C3-11 NOT DONE; `PROJECT_MASTER.md` 10.6 | Give Sir the list; he confirms in the RBI NBFC XLSX | PLAN-C3-11 | HO-C47 |
| AR-O21 | Requirements cut by Claude without Sir's yes: V022 hourly refresh, V028 / V029 studies of other sites and calculators (REQ-2); V019 / V071 called moot (REQ-3). | GAP | low | `requirements/COMPLETE_REQUIREMENTS_REGISTER.csv` rows V022, V028, V029, V019, V071 | Restore V022 (within free minutes, D37), V028 / V029; Sir's yes to close V019 / V071 | REQ-2, REQ-3 | HO-C33, OBS-43 |
| AR-O22 | GitHub Actions free allowance mostly used (about 1,335 wall-clock / 1,708 billed job-minutes since 1 Dec of about 2,000; CI the largest share); without a payment method Actions are blocked when it runs out - the daily chain would stop. | OPS | high | GitHub runs / jobs API 12 Dec 2026; docs.github.com Actions billing | Docs-only changes skip the heavy jobs (DONE 13 Dec 2026, D80); still open: monthly minutes line, Sir checks billing | D37, PLAN-C3-1 | step 7 research |
| AR-O23 | CI never runs `test_workflows_parse.py` (no PyYAML): 14 tests collapse to one skip. | BUG | medium | `engine/tests/test_workflows_parse.py:8`; `.github/workflows/ci.yml:38`; ci-log run 48976840899 | Install pinned pyyaml; fail, not skip, when CI=true | P7, AD16 | step 7 research |
| AR-O24 | Apps Script text expects HTTP 204 from a workflow dispatch; GitHub now returns 200 with the run ID. | DOC | low | PM section 5 Apps Script; docs.github.com REST | Accept 200 and 204 | O-1, AUD-B-03 | step 7 research |
| AR-O25 | Verify-only workflows that also run on pull requests used 248 job-minutes since 5 Dec (14%, re-runs included), not in the G116 plan; redflag-probe and fundamentals-probe never cancel a superseded PR run, news-reader has no concurrency group. | BUG | low | `.github/workflows/redflag_probe.yml:18-20`, `fundamentals_probe.yml:20-22`, `news_reader.yml`; GitHub runs and jobs API 13 Dec 2026 | Cancel superseded pull_request runs (keep schedule / dispatch runs serial); count them per batch; push a PR once after local checks | D81, D37, PLAN-C3-1 | found 13 Dec 2026 (step 8) |

## 8. Documents and records (AR-G)

| ID | Issue (plain words) | Kind | Severity | Evidence | Proposed fix | Register row | Source |
|---|---|---|---|---|---|---|---|
| AR-G01 | Audit A finding AUD-A-11 is recorded nowhere (PM 10.17 lists 01-10, 12, 13, 02b; not in the register, spec 16.1, PR bodies #53-#55, comments or commit messages): it may be an unfixed finding. | DOC | low | `grep -rn AUD-A-11` on main = 0 hits; `PROJECT_MASTER.md:2028-2055` | Recover it from the Audit A session record; add its row, or record "number skipped" | none | AA (new) |
| AR-G03 | Status texts still wrong: "first real run 9 Dec" (a real 2.0 run was committed 7 Dec, 2.1 since 8 Dec); PM section 1 cites `caf51a4` and branch `samples`; PM section 13 says the old key is "still in git history"; D36-D45 dated "10 Dec evening" though PR #41 merged 10 Dec 11:33; PM 1 still asks Sir to upload papers in parts under 10 MB (against Dec8); PM 9 calls the W8 order tickets "Planned" (built in PR #50). | DOC | low | `PROJECT_MASTER.md:35-38, 47-48, 51, 1000, 2254`; DevRep obs 37, 40, 41, 42 | Correct when PM content moves into `plan/` (steps 8-10) | P7 | OBS-37, OBS-40, OBS-41a, OBS-42 |
| AR-G04 | Tests and workflows depend on PROJECT_MASTER section 5 (the Apps Script source of truth and the runbook), which CLAUDE.md rule 10 says will be trimmed or removed. | DOC | low | `engine/tests/test_audit_b_f2_ops.py:312-325`; `engine/tests/test_batch_o_timer.py:19, 194`; `.github/workflows/daily_run.yml:14` | Name the future `plan/` home of the Apps Script text and runbook before trimming PM; move the tests with it | D49 | NEW-11 |
| AR-G05 | Batch R report due to Sir by 24 Dec not finished (R.1b, R.4 open). | GAP | medium | `RESEARCH_UPGRADE_SPEC.md:671` (14.1) | Finish and send with the R.1b / R.4 options and the filings route | R.5 | HO-C41, SPEC-14.1-d |
| AR-G06 | Requirements rows still to re-class: REQ-4 blocked rows (O006 / O014 "blocked" is false; O012 now D51). (REQ-3 is in AR-O21.) | DOC | low | register REQ-4 INVESTIGATE; `requirements/COMPLETE_REQUIREMENTS_REGISTER.csv:7, 15` | Re-class with true evidence in step 6 | REQ-4 | OBS-43, HO-C44b |

## 9. Closed - fixed since the audits (with evidence)

Every row was re-checked on `main` 4058743. "a" = the fixed part of a split finding (its open part is named).

| Source ID | Issue (short) | Evidence it is fixed |
|---|---|---|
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
| AR-N30 (step 7 verifier, G124) | NSE filing links on `nsearchives.nseindia.in` rejected by `ALLOWED_HOSTS` | Fixed 13 Dec 2026 (D80, Sir's yes before step 13): both `.in` hosts allowed; test `test_filings_check_accepts_nse_in_hosts_g124` |
| AR-W12 (OBS-41b, REG-AD3, REG-D4) | Vercel SSO on the production address not confirmed | Vercel API `get_project` 12 Dec 2026 (step 7 PART A): Vercel Authentication on, deployment type "all" (incl. production domains); password protection off; register D4, AD3, PLAN-C3-2 DONE |
| AR-W13 (9D WEB-16, HO-C39) | 29 old Vercel previews and the placeholder not deleted | Vercel API `list_projects` / `list_deployments` 12 Dec 2026: one project, 28 deployments, oldest = #57 merge of 11 Dec 23:18 IST; register Dec5, D71 DONE |
| AR-O03 (REG-PR4, REG-AD15, OBS-37, OBS-38) | Leaked service-account key of 8 Dec; unused service account against AD15 | Google Cloud console 12 Dec 2026: key already deleted ("No keys", so GitHub's cached commit cannot be used; risk of the old commit accepted, D75); service account `newspaper-reader` deleted with Sir's yes; register AD15 DONE |
| AR-G02 (REG-D74) | Two weekday quiet windows in the docs | Sir chose 09:15-11:15 IST (12 Dec 2026); register D74 DONE; `PROJECT_MASTER.md:44, 2259` and the requirements V079 triage text aligned |
| NEW (checked, no issue) | AUD-B-04 commit-time recheck fails closed; AUD-B-07 weekly window; AUD-B-06 clock MISSING; AUD-B-08 exits fill; every `is_long_term_info` caller handles the new return; Apps Script text matches its test; new code IST throughout; 123 tests of the four Audit B files pass; only allowed `.md` files tracked; no stray branches; 86 register evidence cells and 36 Development_Report references resolve on 4058743 (the fresh audit's one doubt, D22a `rules.py:277`, was checked by the verifier: the line is right) | fresh audit of `298ca24..4058743` |

## 10. Out of scope (D78: cut with Sir's own yes - kept only as a record)

REQ-1 (O002, O005, O037, O039, O040, V060, V061, V026), Dec12 (offline shell), D38-4 (algo rows out of Today's list),
D38-5 (old confidence label replaced by pills), D9 (Google AI Studio), R16 (old 50/25/25 formula). None of these is
listed above.

## 11. Register changes made with this report (same PR)

* D22a note points to audit issue AR-E07 (line `engine/decision/rules.py:277` unchanged).
* D74 note points to audit issue AR-G02 (Sir picks the wording).
* PLAN-S0 PARTIAL -> DONE (live empty publishes on `filings-facts`, 11 and 12 Dec).
* D62 evidence adds the code that locks the weekend publishing in (`schedule_guard.py:332-347`, `test_audit_b_f2_ops.py:95`).
* New row PLAN-6 (PARTIAL): the 9 Dec audit's batch 2 / 3 hygiene items Sir accepted with the plan that are still open
  (OPS-20 action pins by commit SHA; WEB-20 latest.json size, `no-store`, runner path) - they had no row.
* D48 note: steps 1-5 done. Counts table updated.
* `RESEARCH_UPGRADE_SPEC.md` header now names `plan/Audit_report.md` among the `plan/` files.
* Step 8 (13 Dec 2026, `plan/Development_SoFar.md`): new issues AR-O25 and AR-A08 (gap rows G128, G129); counts updated.
* Steps 9-10 (13 Dec 2026, `plan/Future_development.md`): new issues AR-N31, AR-N32, AR-N33 and AR-W15 (gap rows G130, G131, G133, G132); counts updated.

**Follow-up the same day (Sir's reply to the step 5 report):** D74 = 09:15-11:15 IST (DONE; AR-G02 closed, docs
aligned); new D79 - the two critical issues go into batch 1 of the build; AR-O03 re-checked in Google Cloud: the leaked
key is deleted ("No keys"); then, with Sir's yes, the unused service account was deleted (AD15 DONE; AR-O03 closed).

## 12. Verification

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
