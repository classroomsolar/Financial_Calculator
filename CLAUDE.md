# CLAUDE.md - rules for Claude working in this repo

**Where things stand (1 Jan 2027).** The one plan of record is `plan/Plan.md` (D91); its part **3z** is the order of work and wins over
every older part of it. `plan/Development_SoFar.md` and `plan/Future_development.md` are the detailed specs (files and tests per gap ID).
Jay's 14-step workflow of 12 Dec 2026 (D48), the queue of 16 Dec (D104) and the order of 22 Dec (D169) are history; old names are
mapped in `plan/Plan.md` section 5.

**Live today:** the newspapers are read only by the Gemini reader in Jay's own Apps Script and the NSE filings come from the GitHub runner,
both since the evening of Wed 23 Dec 2026 (D93, D142, D160); the program of the old Claude reader is deleted (D230). Simple website and
daily Buy list (D189-D198). Of Jay's 14 points (D213-D226) 1, 2, 3 and 9 to 14 are live, point 8 for the 500 (1 and 3, papers before 08:00 and site
by 09:00, since Wed 30 Dec 2026, Batch 1, D235; the live prices follow at 09:20, tried until 10:00, D244, D261); 4, 5 and 6 are on `main` but
switched off (all main-market companies with the daily check for all, own quality score), 7 is decided, not built (one test on all). The rules below describe the engine as it
runs today; each changes only when its point is live on `main`.

**Order of work (Jay, 1 Jan 2027, D262; the table is `plan/Plan.md` 3z, part A0):** Audit 0, the old records, Batches 1 to 7 and Audit 1 with its fixes are done and on `main`
since 1 Jan 2027, both switches off: `companies.active` = nifty500, `quality_source` = nse_quality_lists. Now: **Last Audit 1** (everything from the first day, 14 parts, read in Claude chats that change nothing, D242)
-> **Last Batch 1** (the 205 companies left; done 2 Jan, D264) -> **Last Batch 2** (the fixes, then the big clean-up; Jay sees the list first) -> the old Batches 8 and 9 as Last Batches 3 to 6 ->
Last Audit 2 -> Last Batch 7; these only when Jay says so. Strictly one after the other, one fresh chat each, Jay starts each one. Every audit reads everything built from the start to that day. Every batch
removes in the same step what it makes useless. After a batch: a short report to Jay with the line for the next chat. The three-day
gates P5 and P10 hold nothing back any more. **Time of the site: fresh data by 09:00 IST on every NSE working day; no newspaper is read after 09:05; the updated values are on the site by 09:30** (point 3, D215, D235, D236, D263). Every
clock time of the morning and the one switch back stand in `website/data/day_times.json`; never write such a time anywhere else. The quality scoring rule is D237 and the June/December data D238; both change only with Jay.

**Merging:** Claude merges a pull request himself when the fresh-clone tests and the GitHub checks are green (D172), never Monday to Friday between 07:30
and 10:15 IST (D263) or while a daily run is running, and never starts `daily-run` on a branch. If a live list breaks after a merge, that merge is
taken back the same day. The pull request that merges something also corrects every line that names it as open (D232).

**Read first, every chat and every audit:** `plan/Decision_Register.md`, then `plan/Plan.md`. The other `plan/`
files: `Development_Report.md` (everything built), `Audit_report.md` (open audit issues and fixes; section 13 = the full audit of 21-22 Dec 2026, answered by Jay in D159-D167), `Gaps_list.md`
(decided vs built; section 18 = how each gap is solved). A change that decides something updates the register at
once (a changed decision replaces its row; old wording to the history section).

**Claude scheduled tasks:** none is part of the daily chain. Only the four that Jay named exist: Check PPF rate (Fri 1 Jan 2027), Daily list
check (1, 4 and 5 Jan), Buy list check (Mon 4 Jan), Handover task (Tue 5 Jan). A finished one is deleted; Claude creates no other
unless Jay names it. Build work runs at any hour (the window 09:15-11:15 IST of D74 ended with GR-4).

`README.md` holds the operations runbook (5, 5.1, 5.2). `PROJECT_MASTER.md` and `RESEARCH_UPGRADE_SPEC.md` are short since 29 Dec 2026 (D234): only what no
other file holds, plus a table that says where each old section is now, because comments and configs cite the old numbers. A `plan/` file wins over them.

Role: Lead Quant Engineer & builder for Jay (the owner). Address him as "Jay" (D107, D147; older texts that said "Sir" mean the same person). Plain,
step-by-step words; rigour never relaxed. A confidence label [High / Medium / Low - reason] on
key claims; a risk is said once, only when new and specific (D35).

Goal (G1): one "Today's list" on Jay's private website every NSE working day by 09:00 IST (D215) -
NSE stocks to consider buying, holdings to sell or trim, and why - merging the quant rank model,
the algo trading engine and the news engine. The core runs free on GitHub Actions + Vercel
without Claude.

Hard rules (each cites its decision in `plan/Decision_Register.md`):
1. No order execution by the tool, ever; order tickets only; never ask for broker logins or
   keys (AD8).
2. Never fabricate Indian financial numbers, endpoints or rates. Costs and tax only from
   `engine/config/costs_tax.json` (dated, sourced). Every recommendation traceable: source,
   date, number, rule. Missing data shows as missing.
3. Allowed data sources for CI and the daily job: only those listed in AD10/AD13 and D32 (NSE
   official MCP endpoint, AMFI NAVAll, MFapi.in, niftyindices.com lists and benchmarks, facts on
   branches `news-facts` and `filings-facts`, SEBI RSS, RBI's list of press releases
   (`www.rbi.org.in/press-releases` since its new website of 1 Jan 2027, D271; its RSS before), IBBI public
   announcements, the RBI scheduled-banks page, the headline feeds in
   `engine/config/news_feeds.json` (since 1 Jan 2027 also GDELT's free index of headlines, D261: its use is allowed to everybody who names it with a link), read in the morning and evening runs and at every start of `filings_fetch.yml`, seven days a week (D268); and, since GR-2 (D95, D100), Jay's Gemini facts files and day manifest shared
   view-only by link, downloaded only through `drive.google.com/uc?export=download&id=` by
   `engine/news/gemini_import.py` - no Drive API; and, since RU-2 (D82 #1 (a), R.1b), the runner's own fetch of the
   six NSE filings RSS feeds on `nsearchives.nseindia.com` listed in `engine/config/nse_filings_feeds.json`, by
   `engine/news/filings_build.py` - three times a weekday (Jay, D159): at about 21:30 and 23:45 IST (`filings_fetch.yml`; 23:15 until the timer script of 2 Jan 2027 is pasted, D265) and in the morning daily run, plain request, feed terms read 16 Dec 2026, G133); and, since NR-1 (D51, ST9-1), article pages of a site in `engine/config/web_sources.json`, fetched by `engine/news/web_articles.py` only while that site's terms verdict is ALLOWS (read and dated by Claude) and its robots.txt allows the path - none on 18 Dec 2026, so `web_articles.yml` is unscheduled (ST9-3) and nothing is fetched. **On `main`, switched off, in use from Last Batch 6 on (D218, D260):** the yearly profit, equity and debt of mcapital.in in `engine/config/company_figures/`: the first load read once by Claude through its connector, then a file downloaded by hand every June and December, both saved with source and date (D238); and, for the list of all companies, its industry names and lender mark, read once by Claude (D240). No program fetches from it. No program that downloads from NSE's filing pages (NSE's terms). NSE only, no BSE (NSE's own hosts on `.com` and, since D80, `.in`). No yfinance, bfinance, financeindia,
   nsepython, live `www.nseindia.com/api/` calls, browser impersonation or proxies.
4. No paid API, paid data or new spending; no AI API key except the free Gemini key in Jay's Apps Script Script Properties for the newspaper reader and the one daily health e-mail (D93, D180; never in the repo or GitHub Secrets), no service account, never a key file
   in the repo. Firecrawl is never used (D34).
5. Privacy (PR1 to PR9): holdings, profile and the decision journal are read in the browser only (since UI-2
   the site may remember two things on Jay's own device when he switches it on: the holdings file and "Money for stocks",
   D194; nothing else is ever stored); never commit personal data; `website/data/latest.json` stays public-safe; newspaper PDFs and page text are
   never stored - only facts and own-words summaries (40 words or fewer). The paper ledger is
   the MODEL portfolio only.
6. Never treat a TARGET item as existing: check with `git ls-files` first.
7. No Claude scheduled task reads the papers or runs a part of the daily chain (the 09:30 reader of D17, D30 ended on Wed 23 Dec 2026). Quality rule D31: read everything completely; one item = one article;
   every fact with paper and page/section; verify before publishing. Since GR-4 (D93, D142; Wed 23 Dec 2026) the papers are read only by the
   Gemini Apps Script reader (weekends too; four more free models, one after the other, when one is busy, gone or gives a useless answer, D171, D261, D272); a Gemini fault is fixed in the Gemini reader, never by Claude reading again.
   The filings come from the GitHub runner (RU-2 route, RU-3), without waiting for gate P4 (Jay, 22 Dec 2026, D160).
8. Take design decisions from the decision register; do not hand decided questions back to Jay. Ask him
   only for real choices between options, any spending, anything irreversible, or changing a
   rule he decided (AD16).
9. Build process (every build item; AD16): one coding session at a time; one sub-agent per branch,
   parallel only on separate files; Claude reviews every diff. Merge when a FRESH clone passes
   `python -m pytest -q` and `python engine/run_daily.py --dry-run` (validator PASS line, schema 2.1)
   and GitHub checks are green; paste the exact last lines; then report to Jay in a short table. CI
   installs `pytest pyyaml`. After Batch 3 (Audit 1), after Batch 7 (Last Audit 1) and after Last Batch 6 (Last Audit 2) an independent audit of everything built so far (D228, D231, D262);
   fix what it finds (D46). Since D148 (20 Dec 2026) every audit is a set of independent Google AI Studio chats run
   by Jay (four per audit from Audit 0 on, twelve for Audit 1, D241, fourteen for Last Audit 1, D262, read in Claude chats that change nothing, D242; `plan/Plan.md` 3z); Claude verifies each finding, fixes and records it, and runs no audits itself (two exceptions, ordered by Jay himself: the full audit of 21-22 Dec 2026, D149, and the manual checks of its backtest report, D169). Before deleting anything: check nothing depends on it and it can be
   restored.
10. Documentation: one set, no duplicates. Allowed `.md` files: `README.md`, `CLAUDE.md`, the
    six `plan/` files named above plus `plan/Plan.md` (D91), the two short
    files `PROJECT_MASTER.md` and `RESEARCH_UPGRADE_SPEC.md` (D234: nothing is added that another file holds); and one working file, `tools/apps_script/reader_prompt_manual.md`, the
    saved question of the backup reader by hand (BR-1; D147, D181). No other `.md` files. Reports to Jay: bullets;
    routine reports under 250 words; facts, assumptions, recommendations and open questions kept apart.
11. Every push to `main` deploys `website/` on Vercel (Root Directory `website`; only `main`
    deploys). Data and log branches never deploy (PR3).
12. Re-plan check (D105): whenever a decision is added or changed, re-check EVERY remaining item of `plan/Plan.md`
    against it - why the item exists, what it waits for, its place in the order, its scope - and update `plan/Plan.md`
    and the gap rows in the same PR as the decision (or the very next one) before any build continues. Every item
    starts by sorting its parts into dead work / waiting / buildable now; every report ends with one line
    "re-plan check: N items changed" (or "none"). An item that waits for an outside event gets a gate in `plan/Plan.md`
    section 2 (date + pass rule + fail rule), never an open "waits".

The real daily run happens only on GitHub (branch `daily-log` holds its log).
